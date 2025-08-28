import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { ProjectsController } from './controllers/projects.controller';
import { ProjectsService } from './services/projects.service';
import { Project } from '../entities/project.entity';
import { Organization } from '../entities/organization.entity';
import { User } from '../entities/user.entity';
import { NatsConfig } from '../config/nats.config';

@Module({
    imports: [
        TypeOrmModule.forFeature([Project, Organization, User]),
    ],
    controllers: [ProjectsController],
    providers: [ProjectsService, NatsConfig],
    exports: [ProjectsService],
})
export class ProjectsModule { }
