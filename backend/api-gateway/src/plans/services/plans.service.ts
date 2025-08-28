import { Injectable, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { Plan } from '../../entities/plan.entity';
import { Project } from '../../entities/project.entity';
import { User } from '../../entities/user.entity';
import { CreatePlanDto } from '../dto/create-plan.dto';
import { NatsConfig } from '../../config/nats.config';

@Injectable()
export class PlansService {
    constructor(
        @InjectRepository(Plan)
        private plansRepository: Repository<Plan>,
        @InjectRepository(Project)
        private projectsRepository: Repository<Project>,
        @InjectRepository(User)
        private usersRepository: Repository<User>,
        private natsConfig: NatsConfig,
    ) { }

    async create(createPlanDto: CreatePlanDto, userId: string): Promise<Plan> {
        // Verify user has access to project
        const user = await this.usersRepository.findOne({
            where: { id: userId },
            relations: ['organization']
        });

        const project = await this.projectsRepository.findOne({
            where: {
                id: createPlanDto.projectId,
                organizationId: user.organization.id
            }
        });

        if (!project) {
            throw new NotFoundException('Project not found or access denied');
        }

        // Generate migration plan estimate
        const estimate = await this.generateEstimate(project, createPlanDto.targetStack);

        const plan = this.plansRepository.create({
            projectId: createPlanDto.projectId,
            targetStack: createPlanDto.targetStack,
            estimate,
            rationale: this.generateRationale(createPlanDto.targetStack),
        });

        const savedPlan = await this.plansRepository.save(plan);

        // Publish scan event to start analysis
        const nc = this.natsConfig.getConnection();
        await nc.publish('repo.scan', JSON.stringify({
            projectId: project.id,
            planId: savedPlan.id,
            targetStack: createPlanDto.targetStack,
        }));

        return savedPlan;
    }

    async findAll(projectId: string, userId: string): Promise<Plan[]> {
        // Verify access
        await this.verifyProjectAccess(projectId, userId);

        return this.plansRepository.find({
            where: { projectId },
            order: { createdAt: 'DESC' }
        });
    }

    async findOne(id: string, userId: string): Promise<Plan> {
        const plan = await this.plansRepository.findOne({
            where: { id },
            relations: ['project']
        });

        if (!plan) {
            throw new NotFoundException('Plan not found');
        }

        // Verify user has access to the project
        await this.verifyProjectAccess(plan.projectId, userId);

        return plan;
    }

    private async verifyProjectAccess(projectId: string, userId: string): Promise<void> {
        const user = await this.usersRepository.findOne({
            where: { id: userId },
            relations: ['organization']
        });

        const project = await this.projectsRepository.findOne({
            where: {
                id: projectId,
                organizationId: user.organization.id
            }
        });

        if (!project) {
            throw new NotFoundException('Project not found or access denied');
        }
    }

    private async generateEstimate(project: Project, targetStack: Record<string, any>) {
        // Basic estimation logic - would be enhanced with actual analysis
        return {
            estimatedHours: 40,
            riskLevel: 'medium',
            codemods: [
                'python-print-func',
                'python-fstrings',
                'js-esm-migration'
            ],
            phases: [
                { name: 'analysis', duration: 4 },
                { name: 'codemods', duration: 16 },
                { name: 'testing', duration: 12 },
                { name: 'validation', duration: 8 }
            ]
        };
    }

    private generateRationale(targetStack: Record<string, any>): string {
        const rationales = [];

        if (targetStack.python) {
            rationales.push(`Python ${targetStack.python}: Modern syntax, security updates, performance improvements`);
        }

        if (targetStack.node) {
            rationales.push(`Node ${targetStack.node}: LTS support, performance, ecosystem compatibility`);
        }

        if (targetStack.typescript) {
            rationales.push('TypeScript: Type safety, better IDE support, reduced runtime errors');
        }

        return rationales.join('. ');
    }
}
