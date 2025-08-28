import { Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { Project } from '../../entities/project.entity';
import { Organization } from '../../entities/organization.entity';
import { User } from '../../entities/user.entity';
import { CreateProjectDto, ApplyCodemodsDto } from '../dto/create-project.dto';
import { NatsConfig } from '../../config/nats.config';

@Injectable()
export class ProjectsService {
    constructor(
        @InjectRepository(Project)
        private projectsRepository: Repository<Project>,
        @InjectRepository(Organization)
        private organizationsRepository: Repository<Organization>,
        @InjectRepository(User)
        private usersRepository: Repository<User>,
        private natsConfig: NatsConfig,
    ) { }

    async create(createProjectDto: CreateProjectDto, userId: string): Promise<Project> {
        // Get user's organization
        const user = await this.usersRepository.findOne({
            where: { id: userId },
            relations: ['organization']
        });

        if (!user) {
            throw new NotFoundException('User not found');
        }

        const project = this.projectsRepository.create({
            ...createProjectDto,
            organizationId: user.organization.id,
            createdById: userId,
        });

        const savedProject = await this.projectsRepository.save(project);

        // Publish clone event to NATS
        const nc = this.natsConfig.getConnection();
        await nc.publish('repo.clone', JSON.stringify({
            projectId: savedProject.id,
            repoUrl: savedProject.repoUrl,
            defaultBranch: savedProject.defaultBranch,
        }));

        return savedProject;
    }

    async findAll(userId: string): Promise<Project[]> {
        const user = await this.usersRepository.findOne({
            where: { id: userId },
            relations: ['organization']
        });

        return this.projectsRepository.find({
            where: { organizationId: user.organization.id },
            relations: ['createdBy'],
            order: { createdAt: 'DESC' }
        });
    }

    async findOne(id: string, userId: string): Promise<Project> {
        const user = await this.usersRepository.findOne({
            where: { id: userId },
            relations: ['organization']
        });

        const project = await this.projectsRepository.findOne({
            where: {
                id,
                organizationId: user.organization.id
            },
            relations: ['createdBy', 'organization']
        });

        if (!project) {
            throw new NotFoundException('Project not found');
        }

        return project;
    }

    async clone(id: string, userId: string): Promise<{ message: string }> {
        const project = await this.findOne(id, userId);

        const nc = this.natsConfig.getConnection();
        await nc.publish('repo.clone', JSON.stringify({
            projectId: project.id,
            repoUrl: project.repoUrl,
            defaultBranch: project.defaultBranch,
        }));

        return { message: 'Clone initiated successfully' };
    }

    async applyCodemods(
        id: string,
        applyCodemodsDto: ApplyCodemodsDto,
        userId: string
    ): Promise<{ message: string }> {
        // Verify user has access to project
        const project = await this.findOne(id, userId);

        const nc = this.natsConfig.getConnection();
        await nc.publish('codemod.apply', JSON.stringify({
            project_id: id,
            snapshot_id: applyCodemodsDto.snapshotId,
            rules: applyCodemodsDto.rules,
            scope: applyCodemodsDto.scope,
            parallel: applyCodemodsDto.parallel,
            max_workers: applyCodemodsDto.maxWorkers,
            create_branch: applyCodemodsDto.createBranch,
            branch_name: applyCodemodsDto.branchName,
        }));

        return { message: 'Codemods application initiated successfully' };
    }

    async remove(id: string, userId: string): Promise<void> {
        const project = await this.findOne(id, userId);
        await this.projectsRepository.remove(project);
    }
}
